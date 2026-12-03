import {
  Component,
  EventEmitter,
  Input,
  OnChanges,
  OnInit,
  Output,
  inject,
  ChangeDetectionStrategy
} from '@angular/core';
import { DatasetNode } from 'app/dataset-node/dataset-node';
import { DatasetsTreeService } from 'app/datasets/datasets-tree.service';
@Component({
  selector: 'gpf-treelist-checkbox',
  templateUrl: './treelist-checkbox.component.html',
  styleUrls: ['./treelist-checkbox.component.css'],
  changeDetection: ChangeDetectionStrategy.Eager,
  standalone: false
})
export class StudyFiltersTreeComponent implements OnInit, OnChanges {
  private datasetsTreeService = inject(DatasetsTreeService);

  @Output() public checkboxChangeEvent = new EventEmitter<string>();

  @Input()
  public data: DatasetNode;

  @Input()
  public selectedStudies: Set<string>;

  public ngOnInit(): void {
    // Drop only the '' placeholder that onNavChange() adds. A clear() here would also
    // drop the study filters that the parent restored from the state.
    this.selectedStudies?.delete('');
    this.updateFilterStates(this.data);
  }

  public ngOnChanges(): void {
    this.updateFilterStates(this.data);
  }

  /* eslint-disable */
  public updateFilters($event): void {
    const datasetNode = this.datasetsTreeService.findNodeById(this.data, $event.target.getAttribute('id'));
    if ($event.target.checked) {
      if (datasetNode.children.length > 0) {
        this.getAllChildren(datasetNode.children).forEach(child => {
          this.selectedStudies.add(child);
        });
      } else {
        this.selectedStudies.add(datasetNode.dataset.id);
      }
    } else {
      if (datasetNode.children.length > 0) {
        this.getAllChildren(datasetNode.children).forEach(child => {
          this.selectedStudies.delete(child);
        });
      }
      this.selectedStudies.delete($event.target.id);
    }
    this.checkboxChangeEvent.emit($event.target.id);
    this.updateFilterStates(this.data);
  }
  /* eslint-enable */

  private setCheckbox(checkboxName: string, flag: number): void {
    const elements = document.querySelectorAll(`[id='${checkboxName}']`);
    elements.forEach(element => {
      (element as HTMLInputElement).checked = flag !== 0;
      (element as HTMLInputElement).indeterminate = flag === 1;
    });
  }

  public updateFilterStates(data: DatasetNode): void {
    let checkState = 0;
    data.children.forEach(child => {
      if (child.children.length > 0) {
        this.updateFilterStates(child);
      }
    });
    const children = this.getAllChildren(data.children);
    let selectedCount = 0;
    children.forEach(child => {
      if (this.selectedStudies.has(child)) {
        selectedCount += 1;
      }
    });
    if (selectedCount === children.size) {
      checkState = 2;
    } else if (selectedCount > 0) {
      checkState = 1;
    }
    this.setCheckbox(data.dataset.id, checkState);
  }

  public getAllChildren(
    container: DatasetNode[], list: Set<string> = null, includeDatasets: boolean = false
  ): Set<string> {
    if (list === null) {
      list = new Set<string>();
    }

    container.forEach(child => {
      if (child.children.length === 0 || includeDatasets) {
        list = list.add(child.dataset.id);
      }
      if (child.children.length > 0) {
        list = this.getAllChildren(child.children, list);
      }
    });
    return list;
  }
}
